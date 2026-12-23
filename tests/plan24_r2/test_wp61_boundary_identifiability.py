"""WP61 边界 Q(t) 可辨识性与传递测试。"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
REP = ROOT / "reports/plan24_r2"


def test_wp61_curve_stats_44():
    df = pd.read_csv(REP / "WP61_BOUNDARY_CURVE_STATS.csv")
    assert len(df) == 44
    assert df["volume_m3"].gt(0).all()
    assert df["anchor_q_at_230h_m3s"].notna().all()


def test_wp61_nullspace_anchor_equal():
    ns = pd.read_csv(REP / "WP61_ANCHOR_NULLSPACE.csv")
    assert len(ns) == 6
    assert np.allclose(ns["anchor_q_at_230h_m3s"], 10500.0, atol=1e-6)
    assert ns["volume_m3"].max() / ns["volume_m3"].min() > 1.5
    assert ns["t_peak_h"].max() - ns["t_peak_h"].min() > 30


def test_wp61_transfer_has_lag():
    tr = pd.read_csv(REP / "WP61_TRANSFER_1D.csv")
    assert tr["K_h"].nunique() == 6
    b0 = tr[tr["run_id"] == "B0_SAMEGRID_CONTROL"]
    assert float(b0.loc[b0["K_h"] == 4.0, "lag_shift_h"].iloc[0]) > 0


def test_wp61_family_and_network():
    fam = pd.read_csv(REP / "WP61_BOUNDARY_FAMILY_COMPARISON.csv")
    assert len(fam) >= 10
    assert np.allclose(fam["anchor_q_at_230h_m3s"], 10500.0, atol=1e-6)
    net = pd.read_csv(REP / "WP61_RIVER_NETWORK_CONNECTION.csv")
    assert abs(float(net["injection_distance_m"].iloc[0]) - 33583.314) < 1
    assert abs(float(net["coordinate_conflict_m"].iloc[0]) - 3411.282) < 1
