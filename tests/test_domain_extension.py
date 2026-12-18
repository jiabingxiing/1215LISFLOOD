"""P23-09 域扩展规格/覆盖/已构建状态测试。"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from lfp import domain_builder  # noqa: E402


def test_extension_keeps_origin_and_resolution():
    """扩展只加北侧行；原点/分辨率/行偏移规则不变。"""
    spec = domain_builder.extension_spec(5.0)
    assert spec["xll"] == domain_builder.BASELINE_XLL
    assert spec["yll"] == domain_builder.BASELINE_YLL
    assert spec["res"] == 50.0
    assert spec["rows_added"] == 100
    assert spec["rows_shift"] == spec["rows_added"]
    assert spec["nrows_new"] == spec["nrows_baseline"] + 100


def test_extension_rows_preserve_original_cells():
    """原域行/列号在新域不变（新行号=旧行号+rows_shift），不能半格平移。"""
    spec = domain_builder.extension_spec(5.0)
    assert domain_builder.baseline_cells_preserved(spec)
    assert spec["rows_shift"] == 100


def test_new_top_is_5km_north():
    spec = domain_builder.extension_spec(5.0)
    assert abs(spec["new_top_y"] - spec["baseline_top_y"] - 5000.0) < 1e-6


def test_raw_sources_cover_extension_and_old_processed_is_rebuildable():
    """原始 DEM/MERIT/WorldCover/GRWL/IMERG 覆盖 +5 km；旧 processed/config 需重建。"""
    cov = domain_builder.source_coverage(5.0)
    assert cov["spec"]["new_top_y"] > 2485147.62
    # 原始源全部覆盖，无数据阻塞
    assert cov["blocking"] == []
    for k in ("main_dem_raw", "merit_d8", "worldcover", "grwl", "imerg_raw"):
        assert cov["sources"][k]["covers"], k
    # 旧 processed/AOI 配置只到 22.45N，属可重建
    assert "imerg_E2_grid" in cov["rebuildable"]
    assert "config_aoi" in cov["rebuildable"]


def test_image_lat_extension_requirement_documented():
    cov = domain_builder.source_coverage(5.0)
    src = cov["sources"]["imerg_E2_grid"]
    assert src["lat_range"][1] < 22.5
    assert "lat_max" in src["note"] or "lat" in src["note"]
    # 扩展后的 DEM 已存在，北界应达到扩展要求
    ext = cov["sources"]["extended_dem"]
    assert ext["covers"]
    assert ext["lat_max"] > 22.5


def test_extension_artifacts_registered():
    art = domain_builder.extension_artifacts()
    for k in ("terrain", "channel", "roughness", "forcing"):
        assert k in art["paths"] and k in art["present"]
    # 产物目录必须与正式 processed/config 分开
    for k in ("terrain", "channel", "roughness", "forcing"):
        assert "plan23_ext" in art["paths"][k]
        assert not art["paths"][k].startswith("data/processed/terrain")


def test_outb_plan_records_built_extension():
    plan = domain_builder.build_outb_plan(5.0)
    assert plan["status"] in ("built", "ready_for_build")
    # 原始数据不再阻塞；阻塞项必须为空
    assert plan["out_b"]["blocked_by"] == []
    assert "OUT-B" in plan["conclusion"] or "OUT-B" in plan["out_b"]["run_id_pattern"]
