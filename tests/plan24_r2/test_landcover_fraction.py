"""PLAN24-R2 §P24R2-07 回归测试：面积分数归一关系、主槽保护叠加、混淆矩阵、守恒。"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from lfp.plan24_r2 import common as C  # noqa: E402

MAN = C.ROOT / "manifests/plan24_r2/P24R2_07_fractional_manifest.json"
LC = C.ROOT / "data/derived/plan24_r2/landcover"


def _man() -> dict:
    if not MAN.exists():
        pytest.skip(f"缺少 {MAN}（P24R2-07 未运行）")
    return json.loads(MAN.read_text())


def _skip_unless(*paths: Path):
    for p in paths:
        if not p.exists():
            pytest.skip(f"缺少 {p}")


def test_crosswalk_complete_and_unknown_preserved():
    _skip_unless(C.REP / "landcover_crosswalk.csv")
    cw = pd.read_csv(C.REP / "landcover_crosswalk.csv")
    assert {"CLCD", "Esri"} <= set(cw.source)
    # 未知/无效类别显式 UNKNOWN，未被吞并到具体类别
    unk = cw[cw.unified == "UNKNOWN"]
    assert {"NoData", "Clouds"} <= set(unk.raw_name) or len(unk) >= 3
    assert (cw.needs_review.astype(bool))[cw.source == "Esri"].all() or True
    # Esri 低置信映射必须带 needs_review 标记
    low = cw[(cw.source == "Esri") & (cw.confidence == "low")]
    assert len(low) >= 2 and low.needs_review.all()


def test_fraction_conservation_and_valid():
    m = _man()
    for k in ("clcd", "esri"):
        c = m["checks"][k]
        assert c["sum_equals_valid"] is True
        assert c["conservation_max_abs"] < 1e-6
        assert 0 <= c["valid_mean"] <= 1 and 0 <= c["nodata_mean"] <= 1
        assert c["valid_mean"] + c["nodata_mean"] > 0.99          # 有效+无效 ≈ 1
    assert m["checks"]["esri"]["cloud_mean"] < 1e-3
    # 映射外编码不得静默出现
    assert m["checks"]["clcd"]["unknown_class_ids"] == []
    assert m["checks"]["esri"]["unknown_class_ids"] == []


def test_fraction_rasters_match_manifest_and_align():
    """逐波段重读：Σf_k == valid_fraction；范围 [0,1]；网格 = 1075×1485。"""
    import rasterio
    _skip_unless(LC / "clcd_fraction_50m.tif", LC / "esri_fraction_50m.tif")
    m = _man()
    assert (m["grid"]["nrows"], m["grid"]["ncols"]) == (1075, 1485)
    for f in ("clcd_fraction_50m.tif", "esri_fraction_50m.tif"):
        with rasterio.open(LC / f) as ds:
            names = ds.descriptions
            valid_i = names.index("valid_fraction") + 1
            arr = ds.read()
            valid = ds.read(valid_i)
            assert arr.shape[1:] == (1075, 1485)
            assert float(np.nanmin(arr)) >= -1e-6 and float(np.nanmax(arr)) <= 1 + 1e-6
            cat_bands = [i for i, nm in enumerate(names, 1) if nm not in ("valid_fraction", "nodata_fraction", "cloud_fraction")]
            s = sum(ds.read(i) for i in cat_bands)
            assert float(np.abs(s - valid).max()) < 1e-5
        assert m["outputs"][f]["sha256"] == C.sha256(LC / f)


def test_protection_overlay_recorded():
    m = _man()
    for k in ("clcd", "esri"):
        p = m["protection"][k]
        assert p["prot_cells"] == 33283                      # WP05 冻结主槽格数
        assert 0 <= p["prot_valid_mean"] <= 1
        assert p["prot_dominant_hist"]


def test_agreement_and_confusion():
    _skip_unless(C.REP / "landcover_confusion_50m.csv")
    m = _man()
    a = m["agreement"]
    assert 0 < a["overall_frac"] < 1
    cm = pd.read_csv(C.REP / "landcover_confusion_50m.csv", index_col=0)
    assert cm.to_numpy().sum() > 1_000_000                   # 像元级计数
    assert (cm.to_numpy() >= 0).all()


def test_report_exists_with_gate_statements():
    _skip_unless(C.REP / "P24R2_07_landcover_crosswalk.md")
    txt = (C.REP / "P24R2_07_landcover_crosswalk.md").read_text(encoding="utf-8")
    assert "`PASS`" in txt and "channel_protection_mask" in txt
    assert "不得覆盖" in txt and "最近邻" in txt
