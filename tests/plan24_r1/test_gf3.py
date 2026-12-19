"""P24R1-04/05 GF-3 时间、配准、共同有效区、NoData 与分类差分测试（10 项）。"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import rasterio

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from lfp.diagnostics.plan24_r1.gf3_metadata import (  # noqa: E402
    e1_time_alignment, filename_date, parse_iso_utc, read_xml_fields,
    time_like_fields, to_cst, to_utc,
)
from lfp.diagnostics.plan24_r1.gf3_registration import (  # noqa: E402
    TargetGrid, _reproject, source_grid_info,
)
from lfp.diagnostics.plan24_r1.gf3_water_mask import (  # noqa: E402
    WATER_THRESHOLDS, common_valid, label_patches, min_patch_sensitivity,
    new_water, patch_stats, permanently_watered, valid_from_dn, water_from_dn,
)

DATA = ROOT / "data/processed/plan24_r1"
DER = ROOT / "data/derived/plan24_r1/gf3"
REP = ROOT / "reports/plan24_r1"
GF3 = Path("/data/xiongjiabing/Projects/1023 久隆 贵港 宁明 二维水动力模拟/"
           "2d_hydro_project/data/raw/ningming_validation/淹没深度验证数据-崇左宁明县")


def test_metadata_inventory_and_no_acquisition_time():
    inv = pd.read_csv(DATA / "gf3_product_inventory.csv")
    assert len(inv) >= 40
    assert "sha256" in inv.columns
    ev = pd.read_csv(DATA / "gf3_time_evidence.csv")
    assert len(ev) == 2
    assert (ev["acquisition_start_utc"].isna()).all()
    assert (ev["time_precision"] == "date_only").all()
    assert (ev["metadata_xml_present"] == False).all()  # noqa: E712
    rep = (REP / "P24R1_04_GF3_acquisition_time_audit.md").read_text()
    assert "不可恢复" in rep and "±6 h" in rep and "不是观测精度" in rep
    prov = json.loads((REP / "P24R1_04_GF3_provenance_manifest.json").read_text())
    assert prov["original_modified"] is False
    assert prov["legacy_difference_shp_copy"] is True
    assert "副本" in prov["legacy_difference_shp_note"] and "Erase" in prov["legacy_difference_shp_note"]


def test_time_helpers_and_timezone_flags():
    d = parse_iso_utc("2026-08-24T08:00:00Z")
    assert to_cst(d) == "2026-08-24T16:00:00+08:00"
    assert to_utc(d) == "2026-08-24T08:00:00+00:00"
    # naive 时间视为未知时区，不自动当 UTC
    assert parse_iso_utc("2026-08-24 08:00:00") is None
    # 文件名日期仅用于交叉验证
    assert filename_date("宁明县8月6日SAR影像.tif") == "2026-08-06"
    assert filename_date("宁明县8月24日SAR.tif") == "2026-08-24"
    # 对齐表同时有 UTC 与 CST
    al = pd.DataFrame(e1_time_alignment())
    assert al["time_utc"].notna().sum() >= 3
    assert "2026-08-24 15:00" in set(al["time_utc"])
    assert any("00:40" in str(x) for x in al["time_local"])


def test_xml_fields_and_no_assumed_node_names():
    fields = read_xml_fields(GF3 / "GF3_8月24日水体_宁明县.shp.xml")
    assert len(fields) > 100
    assert any("Erase" in str(f["value"]) for f in fields)
    tl = time_like_fields(fields)
    # 找到的是 ArcGIS 处理日期，不是成像时间
    assert any("20260904" in str(f["value"]) or "2026-09-04" in str(f["value"]) for f in tl)
    rep = (REP / "P24R1_04_GF3_acquisition_time_audit.md").read_text()
    assert "2026-09-04" in rep


def test_target_grid_and_nodata_semantics():
    g = TargetGrid()
    assert g.res == 30.0 and g.width == 2643 and g.height == 2923
    # DN 0 = NoData，不是 dry
    dn = np.array([[0, 5, 20, 80]], dtype=np.uint8)
    valid = valid_from_dn(dn)
    assert valid.tolist() == [[False, True, True, True]]
    w = water_from_dn(dn, 20, valid)
    assert w.tolist() == [[0, 1, 1, 0]]
    # 只比较共同有效区
    cv = common_valid(np.array([1, 1, 0], bool), np.array([1, 0, 1], bool))
    assert cv.tolist() == [1, 0, 0]


def test_common_valid_and_new_water_formula():
    wb = np.array([[1, 0, 1], [1, 1, 0]], dtype=np.uint8)
    wa = np.array([[0, 1, 1], [1, 0, 0]], dtype=np.uint8)
    cv = np.array([[1, 1, 0], [1, 1, 0]], dtype=np.uint8)
    nw = new_water(wb, wa, cv)
    expected = (wa.astype(bool) & ~wb.astype(bool) & cv.astype(bool)).astype(np.uint8)
    assert (nw == expected).all()
    assert nw.tolist() == [[0, 1, 0], [0, 0, 0]]
    # 上一期纯新水但不在 common_valid 的不计
    assert nw[0, 2] == 0


def test_water_mask_rasters_written_and_consistent():
    g = TargetGrid()
    for scen in ("0806", "0824"):
        for t in ("conservative", "primary", "permissive"):
            p = DER / f"gf3_{scen}_water_{t}.tif"
            assert p.exists()
            with rasterio.open(p) as ds:
                assert ds.width == g.width and ds.height == g.height
                assert ds.count == 1 and ds.dtypes[0] == "uint8"
                assert ds.crs.to_epsg() == 32648
                remap = ds.read(1)
            assert set(np.unique(remap)).issubset({0, 1})
    # 阈值单调性：conservative ⊂ primary ⊂ permissive
    for scen in ("0806", "0824"):
        a = rasterio.open(DER / f"gf3_{scen}_water_conservative.tif").read(1).astype(bool)
        b = rasterio.open(DER / f"gf3_{scen}_water_primary.tif").read(1).astype(bool)
        c = rasterio.open(DER / f"gf3_{scen}_water_permissive.tif").read(1).astype(bool)
        assert (a <= b).all() and (b <= c).all() and a.sum() > 0
    # new_water 不含 no_data 或 8/6 已有水
    cv = rasterio.open(DER / "gf3_common_valid_mask.tif").read(1)
    wb = rasterio.open(DER / "gf3_0806_water_primary.tif").read(1)
    wa = rasterio.open(DER / "gf3_0824_water_primary.tif").read(1)
    nw = rasterio.open(DER / "gf3_new_water_primary.tif").read(1)
    assert int(nw.sum()) > 0
    assert not (nw.astype(bool) & ~cv.astype(bool)).any()
    assert not (nw.astype(bool) & wb.astype(bool)).any()
    assert not (nw.astype(bool) & ~wa.astype(bool)).any()


def test_areas_use_ellipsoidal_row_area_not_900():
    acc = pd.read_csv(DATA / "P24R1_05_GF3_area_accounting.csv")
    grid = json.loads((DATA / "P24R1_05_GF3_target_grid.json").read_text())
    med = grid["row_area_m2_median"]
    assert 890 < med < 910 or 898 < med < 901
    # 不能恰好用 900 m²：每行真实面积随纬度略变
    assert abs(med - 900.0) > 0.1
    row = acc[(acc["mask"] == "new_water") & (acc["threshold"] == "primary")
              & (acc["quantity"] == "new_water")].iloc[0]
    # 面积 = 像元数 × 行面积中位数 的量级一致性（±2%）
    approx = row["n_pixels"] * med / 1e6
    assert abs(row["area_km2"] - approx) / approx < 0.02
    assert row["area_km2"] > 0


def test_threshold_sensitivity_and_no_threshold_selection():
    sens = pd.read_csv(DATA / "P24R1_05_GF3_classification_sensitivity.csv")
    assert set(sens["threshold"]) == set(WATER_THRESHOLDS)
    # 阈值升高 → 水体/新增水体面积单调不减
    s = sens.sort_values("dn_max")
    assert (s["water_0824_km2"].diff().dropna() > 0).all()
    assert (s["new_water_km2"].diff().dropna() > 0).all()
    rep = (REP / "P24R1_05_GF3_water_mask_method.md").read_text()
    assert "不按模型" in rep or "不按模型 CSI" in rep
    assert "conservative" in rep and "primary" in rep and "permissive" in rep
    # 参数不符时配置检查会拒绝：阈值与配置一致
    import yaml
    cfg = yaml.safe_load((ROOT / "config/experiments/plan24_r1/gf3_processing.yaml").read_text())
    assert {k: float(v) for k, v in cfg["thresholds"].items()
            if k in WATER_THRESHOLDS} == WATER_THRESHOLDS


def test_patch_labeling_and_min_patch_sensitivity():
    m = np.zeros((20, 20), dtype=np.uint8)
    m[2:5, 2:5] = 1       # 9 px
    m[10:12, 10:12] = 1   # 4 px
    m[15, 15] = 1         # 1 px
    lab = label_patches(m, connectivity=8)
    assert lab["n_patches"] == 3
    ra = np.full(20, 900.0)
    ps = patch_stats(lab["labels"], ra)
    assert ps[0]["n_pixels"] == 9
    assert ps[0]["area_m2"] == pytest.approx(9 * 900.0)
    # perimeter of a 3x3 square = 12 * 30 = 360 m
    assert ps[0]["perimeter_m"] == pytest.approx(360.0)
    sens = min_patch_sensitivity(lab["labels"], ra, thresholds=(0.0, 0.1, 0.5))
    assert sens[0]["n_patches"] == 3 and sens[0]["area_km2"] == pytest.approx(14 * 900 / 1e6)
    assert sens[1]["n_patches"] == 2                 # 1 px 被剔除
    assert sens[2]["n_patches"] == 1                 # 只剩 9 px 斑块


def test_permanent_water_and_aux_layers():
    perm = rasterio.open(DER / "gf3_permanent_water_mask.tif").read(1)
    urban = rasterio.open(DER / "gf3_urban_uncertain_mask.tif").read(1)
    shadow = rasterio.open(DER / "gf3_shadow_layover_uncertain_mask.tif").read(1)
    veg = rasterio.open(DER / "gf3_vegetation_flood_candidate_mask.tif").read(1)
    cv = rasterio.open(DER / "gf3_common_valid_mask.tif").read(1)
    assert perm.sum() > 0 and int(perm.sum()) < int(cv.sum())
    assert not (perm.astype(bool) & ~cv.astype(bool)).any()
    # 永久水体来自 GRWL（多时相），不是单次 8/6
    rep = (REP / "P24R1_05_GF3_water_mask_method.md").read_text()
    assert "GRWL" in rep and "多时相" in rep
    # 辅助层独立输出，不并入 primary 差分
    assert urban.sum() > 0 and shadow.sum() > 0 and veg.sum() > 0
    assert int(urban.sum()) < int(cv.sum())


def test_registration_report_and_no_overclaim():
    rep = (REP / "P24R1_05_GF3_registration_report.md").read_text()
    assert "绝对" in rep and ("未知" in rep or "不能" in rep)
    assert "相对配准" in rep
    assert "nearest" in rep and "bilinear" in rep
    # 不能声称有 RPC/GCP
    assert "没有" in rep and "RPC" in rep
    # shadow proxy 标注低可信度
    g = json.loads((DATA / "P24R1_05_GF3_target_grid.json").read_text())
    assert "low" in g["shadow_proxy"].lower()
    # 共同有效区面积
    acc = pd.read_csv(DATA / "P24R1_05_GF3_area_accounting.csv")
    cva = acc[(acc["mask"] == "common_valid")].iloc[0]["area_km2"]
    assert cva > 2000 and cva < 3200
