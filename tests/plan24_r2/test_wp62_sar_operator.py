"""WP62 SAR 多时相观测算子测试。"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
REP = ROOT / "reports/plan24_r2"


def test_wp62_timeline():
    df = pd.read_csv(REP / "WP62_SAR_SCENE_TIMELINE.csv")
    assert len(df) == 8
    assert df["scene_id"].nunique() == 8
    gg = df[df["scene_id"].str.contains("guigang_20240912")].iloc[0]
    assert abs(float(gg["dt_to_guigang_peak_h"]) + 34.29) < 0.1


def test_wp62_mask_accounting_unobserved():
    df = pd.read_csv(REP / "WP62_SAR_MASK_ACCOUNTING.csv")
    m = df[df["mask_class"] == "M2_unobserved_no_change_map"].iloc[0]
    assert 0.60 < float(m["frac_of_footprint"]) < 0.75
    assert int(m["n_cells"]) > 20000


def test_wp62_phase_counts_sum_to_44():
    df = pd.read_csv(REP / "WP62_SAR_PHASE_BY_HYDROGRAPH.csv")
    assert len(df) == 44
    assert df["phase"].notna().all()
    assert df["phase"].value_counts().sum() == 44


def test_wp62_stratified_and_bootstrap():
    sm = pd.read_csv(REP / "WP62_SAR_STRATIFIED_METRICS.csv")
    assert (sm["stratum_type"] == "total").any()
    assert sm["n_valid"].sum() > 0
    bs = pd.read_csv(REP / "WP62_SAR_BOOTSTRAP_SUMMARY.csv")
    assert len(bs) > 0
    assert (bs["CSI_boot1km_ci_low"] <= bs["CSI"]).mean() > 0.8
