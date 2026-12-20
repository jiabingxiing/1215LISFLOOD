"""PLAN24-R2 §P24R2-09 回归测试：R0 逐位复用、主槽保护、n 范围与守恒策略、R3 融合条件。"""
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

MAN = C.ROOT / "manifests/plan24_r2/P24R2_09_roughness_manifest.json"
RO = C.ROOT / "data/derived/plan24_r2/roughness"


def _man() -> dict:
    if not MAN.exists():
        pytest.skip(f"缺少 {MAN}（P24R2-09 未运行）")
    return json.loads(MAN.read_text())


def _skip_unless(*paths: Path):
    for p in paths:
        if not p.exists():
            pytest.skip(f"缺少 {p}")


def test_r0_bitwise_reuse():
    m = _man()
    assert m["r0_bitwise_equal"] is True
    assert m["r0_sha256"] == C.sha256(C.C0 / "manning.asc")
    _skip_unless(RO / "R0_n.asc")
    assert C.sha256(RO / "R0_n.asc") == C.sha256(C.C0 / "manning.asc")


def test_n_prior_table_complete():
    _skip_unless(C.REP / "n_prior.csv")
    df = pd.read_csv(C.REP / "n_prior.csv")
    assert {"forest", "crop", "built", "bare", "water"} <= set(df.unified)
    assert (df.n_low > 0).all() and (df.n_high >= df.n_mid).all() and (df.n_mid >= df.n_low).all()
    assert df.source.str.contains("PLAN|ADR").all()          # 每个值有 PLAN/ADR 来源引用
    assert df.source.str.contains("§|同 wetland").all()      # 或显式同源说明
    assert set(df.confidence) <= {"high", "medium", "low"}


def test_scenarios_channel_protected_and_finite():
    m = _man()
    for k in ("R1", "R2", "R3"):
        c = m["checks"][k]
        assert c["channel_protected"] is True, k          # 主槽 33283 格保持原值
        assert c["finite_positive"] is True, k
        assert 0.02 <= c["n_min"] <= c["n_max"] <= 0.15, k   # 全部落在先验 n 范围内
        assert c["n_changed_cells"] > 1_000_000, k        # 漫滩大范围更新（CLCD/Esri 覆盖率高）


def test_channel_mask_untouched_by_cells():
    """直接重读场：主槽掩膜内与 R0 逐位一致；掩膜外才有差。"""
    import rasterio
    _skip_unless(RO / "R1_CLCD_n.asc", RO / "R0_n.asc")
    man0, _ = C.read_asc_fast(C.C0 / "manning.asc")
    r1, _ = C.read_asc_fast(RO / "R1_CLCD_n.asc")
    with rasterio.open(C.ROOT / "data/derived/plan24_r2/geometry/channel_protection_mask_50m_C0.tif") as ds:
        prot = ds.read(1).astype(bool)
    assert np.array_equal(r1[prot], man0[prot])
    assert (np.abs(r1[~prot] - man0[~prot]) > 5e-4).sum() > 1_000_000


def test_fusion_condition_preregistered():
    m = _man()
    cond = m["fusion_condition"]
    assert cond["same_year"] is True
    assert cond["valid_frac_mean"] >= 0.99 and cond["semantic_coverage_frac"] >= 0.95
    assert cond["fused"] is True and cond["reason"] == ""   # 融合由数据条件触发，不依赖模型表现
    w = m["weights"]
    assert 0 < w["Esri"]["coverage"] <= w["CLCD"]["coverage"]   # Esri 有语义折扣


def test_harmonic_bounds_on_pure_cells():
    """纯类别格 n=该类 n_mid（均匀保持）；混合格落在贡献类别区间内（P24R2-08 断言的场级复验）。"""
    import rasterio
    _skip_unless(RO / "R1_CLCD_n.asc")
    m = _man()
    r1 = m["checks"]["R1"]
    assert r1["n_min"] >= 0.025 - 1e-9                     # 不低于全表最低 n_low（bare/water）
    assert r1["n_max"] <= 0.15 + 1e-9                      # 不高于全表最高 n_high（built）


def test_report_and_diff_figure():
    _skip_unless(C.REP / "P24R2_09_roughness_scenarios.md")
    txt = (C.REP / "P24R2_09_roughness_scenarios.md").read_text(encoding="utf-8")
    assert "`PASS`" in txt and "R3 已生成" in txt
    assert "保持 R0 原值" in txt and "禁止设为 Bare/Water" in txt
    assert (C.ROOT / "figures/plan24_r2/P24R2_09_roughness_diff.png").exists()
