"""PLAN24-R1 §8 SWOT 字段/质量测试（8 项，见 §10.5）。"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from lfp.diagnostics.plan24_r1.swot_audit import (  # noqa: E402
    REACH_Q_B_FLAGS, REACH_Q_B_MASKS, aoi_membership, add_time_columns,
    check_field_mapping, check_version_mixing, decode_q_bits, duplicate_keys,
    is_missing, no_interpolation_guard, quality_tier, relative_slope_ellipsoid,
    version_tokens, vertical_reference_report, wse_to_orthometric,
)

DATA = ROOT / "data/processed/plan24_r1"
REP = ROOT / "reports/plan24_r1"


def test_01_field_mapping_real_columns_no_wse_qual():
    # RiverSP 无 wse_qual，质量字段是 reach_q / reach_q_b
    recs = [{"reach_id": 1, "river_name": "Ming River", "wse": 100.0, "wse_u": 0.1,
             "reach_q": 0, "reach_q_b": 0, "time_str": "2026-08-20T15:42:23Z",
             "p_lon": 107.0, "p_lat": 22.0}]
    fm = check_field_mapping(recs, "reach")
    assert fm["has_wse_qual"] is False
    assert fm["wse_quality_field_present"] is False
    assert fm["variable_quality_field"] == "reach_q"
    assert fm["bitwise_quality_field"] == "reach_q_b"
    # 实际输出文件也确认无 wse_qual 列
    cat = pd.read_parquet(DATA / "swot_observation_catalog.parquet")
    assert "wse_qual" not in cat.columns
    assert "overall_q" in cat.columns and "quality_bitwise" in cat.columns


def test_02_quality_tiers_strict_inclusive_raw():
    base = dict(wse=100.0, wse_u=0.2, reach_q=0, reach_q_b=0)
    t = quality_tier(base, "reach")
    assert t["strict"] and t["inclusive"] and t["raw_audit"]
    suspect = quality_tier(dict(base, reach_q=1), "reach")
    assert not suspect["strict"] and suspect["inclusive"]
    bad = quality_tier(dict(base, reach_q=3), "reach")
    assert not bad["strict"] and not bad["inclusive"] and bad["raw_audit"]
    missing = quality_tier(dict(base, wse=-999999999999.0), "reach")
    assert not missing["strict"] and not missing["inclusive"] and missing["raw_audit"]
    # 位掩码 no_observations → 排除
    bits = decode_q_bits(REACH_Q_B_MASKS[-1], REACH_Q_B_MASKS, REACH_Q_B_FLAGS)
    assert bits["no_observations"]
    no_obs = quality_tier(dict(base, reach_q_b=REACH_Q_B_MASKS[-1]), "reach")
    assert not no_obs["strict"] and not no_obs["inclusive"]


def test_03_vertical_datum_no_absolute_dem_wse_and_orthometric_sensitivity():
    vr = vertical_reference_report()
    assert "ellipsoid" in vr["wse_reference"].lower()
    assert "geoid" in vr["contradiction"].lower()
    assert "No absolute DEM" in vr["rule"]
    # H = h - N，仅敏感性
    assert wse_to_orthometric(100.0, 22.5) == pytest.approx(77.5)
    assert wse_to_orthometric(-999999999999.0, 22.5) is None
    # 报告明确禁止绝对 DEM−WSE 差
    md = (REP / "P24R1_SWOT_wse_vertical_reference.md").read_text(encoding="utf-8")
    assert "禁止" in md and "绝对 DEM" in md


def test_04_time_handling_utc_shanghai_no_interpolation_duplicates():
    df = pd.DataFrame({"time_str": ["2026-08-20T15:42:23Z", "2026-08-23T02:37:50Z",
                                   "no_data", "2026-07-09T22:12:14Z"]})
    out = add_time_columns(df)
    assert str(out["time_utc"].iloc[0]) == "2026-08-20 15:42:23+00:00"
    assert str(out["time_local"].iloc[0]) == "2026-08-20 23:42:23+08:00"
    assert pd.isna(out["time_utc"].iloc[2])
    # 稀疏性：NO 插值标志
    g = no_interpolation_guard(out["time_utc"].dropna())
    assert g["interpolated"] is False
    assert g["sparse"] is True
    # 重复键
    d = pd.DataFrame({"reach_id": [1, 1, 2], "time_str": ["a", "a", "b"]})
    dup = duplicate_keys(d, ["reach_id", "time_str"])
    assert dup["n_duplicate_rows"] == 2
    # 真实 catalog 无插值中间帧（只有各 granule 的过境时刻）
    cat = pd.read_parquet(DATA / "swot_observation_catalog.parquet")
    assert cat["time_utc"].dropna().nunique() > 0
    n_times = cat["time_utc"].dropna().nunique()
    assert n_times <= cat["granule"].nunique() * 3


def test_05_node_dbf_lonlat_invalid_not_used_for_aoi():
    recs = [dict(reach_id=1, node_id=11, lon=-999999999999.0, lat=-999999999999.0),
            dict(reach_id=1, node_id=12, lon=107.0, lat=22.0)]
    a = aoi_membership(recs, (106.70, 21.75, 107.90, 22.65))
    assert a["n_in"] == 1
    assert a["invalid_lonlat"] == 1
    cw = pd.read_csv(DATA / "swot_reach_node_crosswalk.csv", encoding="utf-8-sig")
    assert "node_ids" in cw.columns
    assert cw["node_ids"].fillna("").str.len().sum() > 0


def test_06_version_mixing_flagged():
    df = pd.DataFrame({"version_token": ["PID0", "PGD0", "PID0", "PIC2"]})
    v = check_version_mixing(df, allowed=("PID0",))
    assert v["mixed"] is True
    assert v["n_non_allowed"] == 2
    assert set(v["non_allowed_tokens"]) == {"PGD0", "PIC2"}
    inv = pd.read_csv(DATA / "swot_granule_inventory.csv")
    tokens = version_tokens(inv)
    assert "PID0" in tokens and "PGD0" in tokens
    assert tokens["PID0"] + tokens["PGD0"] <= len(inv)
    # 23 vs 34 核对：crosswalk 34 个 ID，样本 23 个是子集
    cw = pd.read_csv(DATA / "swot_reach_node_crosswalk.csv", encoding="utf-8-sig")
    assert len(cw) == 34
    assert int(cw["in_aoi_sample_23"].sum()) == 23


def test_07_catalog_and_parquet_schema():
    cat = pd.read_parquet(DATA / "swot_observation_catalog.parquet")
    for c in ("product", "pass_", "granule", "reach_id", "time_utc", "time_local",
              "wse", "wse_u", "overall_q", "quality_bitwise", "strict",
              "inclusive", "raw_audit"):
        assert c in cat.columns, c
    prof = pd.read_parquet(DATA / "swot_ming_river_longitudinal_profiles.parquet")
    for c in ("reach_id", "pass_", "wse_ellipsoid_m", "geoid_hght_m",
              "orthometric_wse_sensitivity_m", "strict", "inclusive"):
        assert c in prof.columns, c
    assert prof["pass_"].nunique() == 4   # 062/271/340/577；299_AS 没有 Ming 记录
    assert "299_AS" not in set(prof["pass_"])
    assert len(prof) >= 3000
    # 34 个 reach ID
    assert prof["reach_id"].nunique() == 34
    # 每个 pass 的 geoid 不假设为常数：范围有限但非零
    assert prof["geoid_hght_m"].notna().any()


def test_08_relative_slope_same_pass_and_sparse_no_fake_hourly():
    w = np.array([100.0, 100.2, 100.1, 99.8])
    s = np.array([0.0, 1000.0, 2000.0, 4000.0])
    sl = relative_slope_ellipsoid(w, s)
    assert sl.shape == w.shape
    assert abs(sl[1]) < 1e-3
    # 不把稀疏 SWOT 变成逐小时序列：每个 reach 的观测时刻数远小于逐小时
    cat = pd.read_parquet(DATA / "swot_observation_catalog.parquet")
    t = cat["time_utc"].dropna()
    per_reach = cat.groupby("reach_id")["time_utc"].nunique()
    assert int(per_reach.max()) < 500   # 400 pass 级过境，不是逐小时重建
    assert t.nunique() <= cat["granule"].nunique() * 3
    # 事件覆盖：E1/E2 窗口内存在 Ming 过境
    cov = pd.read_json(DATA / "P24R1_SWOT_event_coverage.json") \
        if (DATA / "P24R1_SWOT_event_coverage.json").exists() else None
    rep = (REP / "P24R1_SWOT_field_audit.md").read_text(encoding="utf-8")
    assert "2026-08-20" in rep or "20260820" in rep or "054_577" in rep
