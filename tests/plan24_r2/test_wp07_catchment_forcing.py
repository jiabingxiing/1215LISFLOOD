"""WP07 回归测试：1270 km² 流域/降雨审计 + Q 集合 + 6h 短窗敏感性（只读产物）。"""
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

RAIN = C.REP / "WP07_RAINFALL_ENSEMBLE.parquet"
QUP = C.REP / "WP07_QUP_ENSEMBLE.csv"
YAML = C.REP / "WP07_BOUNDARY_UNCERTAINTY.yaml"
SW = C.REP / "WP07_SHORT_WINDOW_SENSITIVITY.csv"
MAN = C.MAN / "P24R2_WP07_catchment_forcing.json"


def _need(*ps):
    for p in ps:
        if not p.exists():
            pytest.skip(f"缺少 {p}")


def test_rainfall_ensemble():
    _need(RAIN)
    d = pd.read_parquet(RAIN)
    assert len(d) == 288
    assert "imerg_catch_mm_h" in d.columns and "era5_catch_mm_h" in d.columns
    assert d.imerg_catch_mm_h.sum() > d.era5_catch_mm_h.sum() > 0
    assert d.epoch_s.iloc[1] - d.epoch_s.iloc[0] == 3600
    assert abs(float(d.imerg_catch_mm_h.sum()) - 502.2) < 1.0
    assert abs(float(d.era5_catch_mm_h.sum()) - 180.5) < 1.0
    assert np.isfinite(d.imerg_catch_mm_h).all()


def test_qup_ensemble_fields_and_ranges():
    _need(QUP)
    q = pd.read_csv(QUP)
    assert len(q) == 12
    for c in ["member", "path", "volume_m3", "peak_m3s", "peak_time_h", "rise_slope_m3s_per_h",
              "peak_width_h", "recession_tau_h", "effective_rain_mm", "runoff_coeff"]:
        assert c in q.columns
    assert set(q.path) == {"A_rainfall_runoff", "B_regionalization"}
    assert q.volume_m3.min() > 1e8 and q.volume_m3.max() < 6e8
    assert q.peak_m3s.max() < 4000
    # Path B 两个 alpha 应落在 1729–1945
    b = q[q.path == "B_regionalization"]
    assert b.peak_m3s.min() > 1700 and b.peak_m3s.max() < 2000
    # 体积 vs 有效雨深一致性
    va = q[q.path == "A_rainfall_runoff"].iloc[0]
    assert abs(va.volume_m3 - va.effective_rain_mm * 1e6 * 1269.4 * 1e-3) / va.volume_m3 < 0.02


def test_boundary_uncertainty_yaml():
    _need(YAML)
    import yaml
    y = yaml.safe_load(YAML.read_text())
    assert y["wp"] == "WP07"
    assert abs(y["catchment"]["area_km2"] - 1269.4) < 1
    assert y["ensemble"]["n_members"] == 12
    assert "不" in y["uncertainty_components"]["not_a_probability"]
    assert "没有" in y["actual_injection"]["c0_east_boundary"] or "无" in y["actual_injection"]["c0_east_boundary"]


def test_short_window_csv():
    _need(SW)
    d = pd.read_csv(SW)
    assert len(d) == 14
    assert set(d.window) == {"W1", "W2"} and set(d.member) == {"BASE", "HIGH20", "LOW20",
                                                                 "EARLY3", "LATE3", "WIDE", "NARROW"}
    # 方向：W1 HIGH20 县城峰值 > BASE > LOW20
    w1 = d[d.window == "W1"].set_index("member")
    assert w1.loc["HIGH20", "peak_m_80704100"] > w1.loc["BASE", "peak_m_80704100"] > w1.loc["LOW20", "peak_m_80704100"]
    assert abs(w1.loc["BASE", "peak_m_80704100"] - w1.loc["WIDE", "peak_m_80704100"]) < 0.005
    assert (d.n_snap == 13).all()
    assert d.dV_m3.notna().all() and d.dV_m3.abs().max() < 1e8


def test_manifest():
    _need(MAN)
    m = json.loads(MAN.read_text())
    assert m["wp"] == "WP07"
    assert m["ensemble"]["n_members"] == 12
    assert abs(m["rain_totals"]["imerg_catch"] - 502.2) < 1
