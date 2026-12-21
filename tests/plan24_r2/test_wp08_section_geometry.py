"""WP08 回归测试：断面水力几何、宽度来源分级与分辨率误差（只读产物）。"""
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

TBL = C.REP / "WP08_SECTION_HYDRAULIC_GEOMETRY.csv"
DIR = C.REP / "WP08_RATING_CURVE_SCALE_TESTS"
MAN = C.MAN / "P24R2_WP08_section_geometry.json"


def _need(*paths: Path):
    for p in paths:
        if not p.exists():
            pytest.skip(f"缺少 {p}")


def test_section_table_complete():
    _need(TBL)
    m = pd.read_csv(TBL)
    assert len(m) == 109
    assert m["valid"].sum() == 108
    assert int(m.loc[~m["valid"], "k"].iloc[0]) == 32
    assert m.width_source.notna().all()
    assert set(m.width_source.unique()) <= {"grwl_guard", "grwl_guard_clipped_low",
                                            "grwl_guard_clipped_high", "empirical_fallback"}
    assert set(m.confidence_tier.unique()) <= {"remote_sensing_width__dem_derived_bed",
                                               "empirical_width__dem_derived_bed", "unknown"}
    assert (m.loc[m["valid"], "W_m_band"] > 0).all()
    assert m.loc[m["valid"], "n_cells_50m"].min() >= 1


def test_narrow_sections_list():
    _need(TBL)
    m = pd.read_csv(TBL)
    v = m[m["valid"]]
    risk = v[v.high_resolution_risk]
    assert len(risk) == 24
    assert abs(len(risk) / len(v) - 0.2222) < 0.01
    assert (risk.n_cells_50m < 3).all()
    assert sorted(risk.k.astype(int).tolist()) == [4, 5, 11, 13, 16, 24, 33, 35, 37, 39, 45, 48,
                                                  53, 55, 57, 60, 61, 62, 69, 81, 86, 96, 97, 98]


def test_resolution_error_files_and_values():
    _need(TBL, DIR / "WP08_50m_vs_12.5m_error.csv", DIR / "WP08_section_geometry_by_resolution.csv",
          DIR / "WP08_orientation_experiment.csv")
    g = pd.read_csv(DIR / "WP08_section_geometry_by_resolution.csv")
    assert set(g.resolution.unique()) == {"10m", "12.5m", "25m", "50m"}
    assert g.valid.sum() == 4 * 108
    e = pd.read_csv(DIR / "WP08_50m_vs_12.5m_error.csv")
    assert len(e) == 108
    assert e.rel50_W_band_m.abs().max() < 1e-9          # 带由 50 m 走廊固定
    assert e.rel50_K_ref.abs().median() > 0.05
    assert (e.rel50_K_ref.abs() > 0.10).sum() >= 40


def test_orientation_experiment_analytic_truth():
    _need(DIR / "WP08_orientation_experiment.csv")
    a = pd.read_csv(DIR / "WP08_orientation_experiment.csv")
    assert len(a) == 5 * 7 * 3
    assert set(a.theta_deg.unique()) == {0, 15, 30, 45, 60, 75, 90}
    assert set(a.W_m.unique()) == {50.0, 100.0, 150.0, 200.0, 400.0}
    assert set(a.dx_m.unique()) == {10.0, 25.0, 50.0}
    # 解析值：A=W·D (D=4), P=W+2D
    assert np.allclose(a.A_analytic, a.W_m * 4.0)
    assert np.allclose(a.P_analytic, a.W_m + 8.0)
    # 45° 最差
    med = a.groupby("theta_deg").relK.apply(lambda v: v.abs().median())
    assert med.idxmax() == 45
    # 湿周误差量级 < 10%
    assert a.relP.abs().median() < 0.10


def test_manifest_verdict_and_hashes():
    _need(MAN)
    m = json.loads(MAN.read_text())
    assert m["wp"] == "WP08"
    assert m["sections_total"] == 109 and m["sections_valid"] == 108
    assert m["width"]["n_lt3cells"] == 24
    assert m["verdict"]["sgc_recommended"] is True
    assert m["vertical_datum"]["ground_truth"] is False
    assert len(m["inputs"]) >= 6
    assert len(m["outputs"]) >= 4
