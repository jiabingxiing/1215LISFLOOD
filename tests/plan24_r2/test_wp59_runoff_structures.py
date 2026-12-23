"""WP59 产流结构对照测试。"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
REP = ROOT / "reports/plan24_r2"


def test_wp59_matrix_size_and_closure():
    df = pd.read_csv(REP / "WP59_RUNOFF_STRUCTURE_MATRIX.csv")
    assert len(df) == 55
    assert df["structure"].nunique() == 7
    assert (df["mass_closure_residual_mm"].abs() < 1e-9).all()
    assert (df["net_depth_mm"] <= df["gross_depth_mm"] + 1e-9).all()


def test_wp59_structure_families_present():
    df = pd.read_csv(REP / "WP59_RUNOFF_STRUCTURE_MATRIX.csv")
    need = {"R0_NO_LOSS", "R1_CN_EVENT", "R2a_SMA_CN", "R2b_MCN_TVR", "R3_GREEN_AMPT",
            "R4_XAJ_BUCKET", "R5_KARST_DUAL"}
    assert need <= set(df["structure"])


def test_wp59_ga_infiltration_physics():
    from lfp.runoff import SOIL_SCENARIO_ENSEMBLE, green_ampt_series
    p = np.zeros(30); p[5:10] = 20.0
    g = green_ampt_series(p, 1.0, SOIL_SCENARIO_ENSEMBLE[0])
    assert g["ledger"]["cumulative_infiltration_mm"] >= 0
    assert np.all(g["net_rate_mm_h"] >= 0)


def test_wp59_sma_and_xaj_mass_conservation():
    from lfp.plan24_r2.runoff_structures import sma_cn_continuous, xaj_bucket, karst_dual_path
    p = np.zeros(50); p[5:8] = 30.0
    net, led, ex = sma_cn_continuous(p, 1.0)
    assert abs(led["net_depth_mm"] - float(net.sum())) < 1e-9
    net2, led2, ex2 = xaj_bucket(p, 1.0)
    assert led2["net_depth_mm"] <= led2["gross_depth_mm"] + 1e-9
    net3, led3, ex3 = karst_dual_path(p, 1.0)
    assert led3["net_depth_mm"] <= led3["gross_depth_mm"] + 1e-9
