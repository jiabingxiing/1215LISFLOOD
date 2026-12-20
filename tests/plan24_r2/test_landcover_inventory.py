"""PLAN24-R2 §P24R2-06 回归测试：土地覆盖数据清点与元数据审计。

只依赖入库的轻量清单/manifest/报告；原始数据目录在本机存在时才做只读复检（否则跳过）。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from lfp.plan24_r2 import common as C  # noqa: E402

MAN = C.ROOT / "manifests/plan24_r2/landcover_source_manifest.json"
CLCD_DIR = Path("/data/xiongjiabing/Datasets/洪涝相关数据/CLCD")
ESRI_DIR = Path("/data/xiongjiabing/Datasets/洪涝相关数据/Esri_Annu_LULC")


def _man() -> dict:
    if not MAN.exists():
        pytest.skip(f"缺少 {MAN}")
    return json.loads(MAN.read_text())


def _skip_unless(*paths: Path):
    for p in paths:
        if not p.exists():
            pytest.skip(f"缺少 {p}")


def test_status_provenance_recorded():
    m = _man()
    prov = m["provenance"]
    assert prov["clcd"]["classes"]["1"] == "Cropland" and prov["clcd"]["classes"]["9"] == "Wetland"
    assert prov["esri"]["classes"]["10"] == "Clouds"
    assert "UNKNOWN" in prov["clcd"]["license"] and "UNKNOWN" in prov["esri"]["license"]
    assert prov["esri"]["class_semantics_source"].startswith("公开产品文档")
    assert m["consistency"]["both_are_static_proxy"] is True


def test_inventories_hashed():
    _skip_unless(C.REP / "clcd_inventory.csv", C.REP / "esri_inventory.csv")
    cl = pd.read_csv(C.REP / "clcd_inventory.csv", dtype={"sha256": str})
    es = pd.read_csv(C.REP / "esri_inventory.csv", dtype={"sha256": str})
    assert (cl.sha256.str.len() == 64).all() and (es.sha256.str.len() == 64).all()
    assert (cl.zip_integrity.dropna() == "OK").all()
    assert len(es) == 8 and len(cl) >= 35
    # 域内使用的切片哈希与清单一致（本机有原始数据时）
    if (CLCD_DIR / "CLCD_v01_2025_albert_province/CLCD_v01_2025_albert_guangxi.tif").exists():
        r = cl[cl.relative_path.str.contains("guangxi")].iloc[0]
        assert r.sha256 == C.sha256(CLCD_DIR / "CLCD_v01_2025_albert_province/CLCD_v01_2025_albert_guangxi.tif")


def test_domain_tiles_and_nodata_cloud():
    m = _man()
    # 只有 48Q（真 EPSG:32648）域四角全含（跨带图幅已按真实 CRS 判定排除）
    inside = [k for k, v in m["esri_raster_meta"].items() if v["domain_coverage"]["corners_inside_all"]]
    assert inside == ["48Q_20250101-20251231.tif"]
    hist = m["domain_class_hist"]["Esri/48Q_20250101-20251231.tif"]
    assert hist["nodata_frac"] < 1e-4 and hist["frac"].get(10, 0.0) < 1e-3
    ch = m["domain_class_hist"]["CLCD_guangxi"]
    assert ch["nodata_frac"] < 1e-4
    # CLCD 域内类别值域合法（不得有超出 0–9 的编码被静默吞并）
    assert set(map(str, ch["hist"])) <= set(m["provenance"]["clcd"]["classes"])


def test_report_and_figure_exist():
    _skip_unless(C.REP / "P24R2_06_landcover_inventory.md")
    txt = (C.REP / "P24R2_06_landcover_inventory.md").read_text(encoding="utf-8")
    assert "`PASS`" in txt and "许可 UNKNOWN" in txt and "静态土地覆盖代理" in txt
    assert (C.ROOT / "figures/plan24_r2/P24R2_06_coverage_nodata.png").exists()
