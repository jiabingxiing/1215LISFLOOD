"""PLAN24-R2 §P24R2-03 回归测试：几何候选审计（候选哈希、网格对齐、改变范围、主槽保护掩膜）。

只依赖入库的轻量 manifest、差值栅格与候选 ASCII/GeoTIFF（`data/derived/plan24_r2/` 入库，
大文件缺失时跳过，不伪称通过）。冻结 C0 `dem.asc` 缺失时（仓库不含 runs/ 大文件）跳过对应检查。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from lfp.plan24_r2 import common as C  # noqa: E402

MAN = C.MAN / "P24R2_03_geometry_manifest.json"
GEOM = C.ROOT / "data/derived/plan24_r2/geometry"


def _man() -> dict:
    if not MAN.exists():
        pytest.skip(f"缺少 {MAN}")
    return json.loads(MAN.read_text())


def _skip_unless(*paths: Path):
    for p in paths:
        if not p.exists():
            pytest.skip(f"缺少 {p}")


# ---------------------------------------------------------------- 状态与门禁
def test_status_pass_and_all_checks():
    m = _man()
    assert m["status"] == "PASS"
    assert all(m["checks"].values()), m["checks"]
    assert set(m["checks"]) >= {"frozen_hashes_match_r1", "builder_reproduces_C0_bitwise", "grids_compatible",
                                "change_footprint_within_design", "no_unexplained_change"}


def test_frozen_r1_hashes_unchanged():
    m = _man()
    fh = m["frozen_hashes"]
    assert fh["all_match"] is True
    for k, v in fh.items():
        if isinstance(v, dict) and "sha256" in v:
            assert v["sha256"] == v["r1"], k
            p = C.ROOT / v["path"]
            _skip_unless(p)
            assert C.sha256(p) == v["sha256"], k


def test_candidate_ledger_complete():
    m = _man()
    led = {r["candidate"]: r for r in m["ledger"]}
    assert set(led) >= {"C0", "C2", "C2a"}
    assert led["C0"]["status"] == "FROZEN"
    assert led["C2"]["status"] == "FROZEN_R1"
    assert led["C3"]["status"] == "NOT_DISTINCT_GEOMETRY_FOR_E2"   # C3 与 C2 同走廊，对 E2 不是独立几何
    assert led["C2a"]["status"] == "DERIVED_THIS_WP"


def test_ascii_dem_hashes_match_manifest():
    m = _man()
    sha = m["ascii_dem_sha256"]
    assert set(sha) >= {"C0", "C2", "C2a"}
    files = {"C0": C.C0 / "dem.asc", "C2": GEOM / "C2_R1frozen_dem_50m_E2.asc", "C2a": GEOM / "C2a_dem_50m_E2.asc"}
    for k, p in files.items():
        _skip_unless(p)
        assert C.sha256(p) == sha[k], k


# ---------------------------------------------------------------- 网格对齐与改变范围
def test_candidate_grids_aligned_and_domain_complete():
    m = _man()
    a = m["alignment"]
    assert a["compatible"] is True
    assert a["C0"]["shape"] == [1075, 1485] and a["C0"]["nodata_cells"] == 0
    assert a["C2"]["shape_used"] == [1075, 1485] and a["C2"]["nodata_cells_in_domain"] == 0
    assert a["C2a"]["shape"] == [1075, 1485] and a["C2a"]["nodata_cells"] == 0 and a["C2a"]["header_equal_C0"] is True
    dem0, _ = C.read_asc_fast(C.C0 / "dem.asc")
    for name, f in (("C2", GEOM / "C2_R1frozen_dem_50m_E2.asc"), ("C2a", GEOM / "C2a_dem_50m_E2.asc")):
        _skip_unless(f)
        dem, _ = C.read_asc_fast(f)
        assert dem.shape == dem0.shape == (1075, 1485)


def test_change_footprint_within_design():
    """C2a 的改变必须全部落在设计走廊内（K0=K3=0），且只回填不下切（下切格=0）。

    C2（R1 冻结 partitioned）允许 K2 符号违例=407：下切全部来自“占比<0.25 改用均值”规则
    （n_lowered_outside_partition_rule=0），不是河道下切；C2a 必须违例为 0。
    """
    m = _man()
    ds = {d["candidate"]: d for d in m["diff_stats"]}
    for lab in ("C2", "C2a"):
        d = ds[lab]
        assert d["K0_outside_design"] == 0, lab            # 两者都没有走廊子格的格不得改变
        assert d["K3_added_corridor"] == 0, lab            # 候选不得新增走廊格
        assert d["n_lowered_outside_partition_rule"] == 0, lab
        assert d["K1_sign_violations"] == 0, lab
    assert ds["C2a"]["K2_sign_violations"] == 0 and ds["C2a"]["n_lowered"] == 0
    assert ds["C2a"]["n_changed"] == 95                    # 审计报告口径（改变格 95，全为回填）
    c2 = ds["C2"]
    assert c2["K2_sign_violations"] == c2["n_lowered_in_partition_rule"] == 407  # 已知聚合规则副作用


def test_diff_rasters_recount_matches_manifest():
    """重算差值栅格的非零格数与 manifest 一致；C2 在 partitioned 规则格外与 C2a 逐位相同。"""
    import rasterio
    m = _man()
    ds = {d["candidate"]: d for d in m["diff_stats"]}
    f2 = C.ROOT / "data/derived/plan24_r2/geometry/diff_C2_minus_C0_50m_E2.tif"
    f2a = C.ROOT / "data/derived/plan24_r2/geometry/diff_C2a_minus_C0_50m_E2.tif"
    _skip_unless(f2, f2a)
    with rasterio.open(f2) as src:
        d2 = src.read(1)
    with rasterio.open(f2a) as src:
        d2a = src.read(1)
    n2 = int((np.abs(d2) >= 0.005).sum())
    n2a = int((np.abs(d2a) >= 0.005).sum())
    assert n2 == ds["C2"]["n_changed"] and n2a == ds["C2a"]["n_changed"]
    # 规则格外（C2a 未改变处）C2 与 C2a 逐位相同（同审计脚本口径重算规则掩膜）
    F = 4
    with rasterio.open(C.ROOT / "data/derived/plan24_r1/topology/corridor_topology_v1_12p5m.tif") as src:
        cand = (src.read(1) > 0).astype(np.float32)
    part = cand[: 1075 * F, : 1485 * F].reshape(1075, F, 1485, F).mean(axis=(1, 3))
    outside = (np.abs(d2a) < 0.005) & ~((part > 0) & (part < 0.25))
    assert np.array_equal(d2[outside], d2a[outside])


# ---------------------------------------------------------------- 主槽保护掩膜
def test_channel_protection_mask():
    """主槽保护掩膜存在、与模型网格对齐，且与糙率主槽（manning.asc==0.03）完全一致。"""
    import rasterio
    m = _man()
    mp = GEOM / "channel_protection_mask_50m_C0.tif"
    _skip_unless(mp)
    with rasterio.open(mp) as src:
        prot = src.read(1).astype(bool)
    assert prot.shape == (1075, 1485)
    man, _ = C.read_asc_fast(C.C0 / "manning.asc")
    rough_channel = np.isclose(man, 0.03)
    assert int(prot.sum()) == m["masks"]["roughness_channel_cells"] == int(rough_channel.sum())
    assert np.array_equal(prot, rough_channel)   # 掩膜 = 糙率主槽格；后续土地覆盖糙率不得覆盖


def test_wp03_report_exists_and_matches_manifest():
    rep = C.REP / "P24R2_03_geometry_candidate_audit.md"
    _skip_unless(rep)
    txt = rep.read_text(encoding="utf-8")
    assert "`PASS`" in txt and "C2a" in txt
    m = _man()
    assert m["status"] == "PASS"
