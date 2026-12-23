"""WP58 降雨率—累计—净雨闭环测试。"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
REP = ROOT / "reports/plan24_r2"


def test_wp58_contract_matrix_all_ok():
    df = pd.read_csv(REP / "WP58_CONTRACT_MATRIX.csv")
    assert len(df) >= 10
    assert df["ok"].astype(str).str.lower().eq("true").all()


def test_wp58_synthetic_sequences():
    df = pd.read_csv(REP / "WP58_RAIN_SEQUENCE_SYNTHETIC.csv")
    assert len(df) == 9
    assert np.allclose(df["abs_err_mm"].astype(float), 0.0, atol=1e-12)


def test_wp58_deviations_six():
    df = pd.read_csv(REP / "WP58_CONTRACT_DEVIATIONS.csv")
    assert len(df) == 6
    assert set(df["deviation_id"]) == {f"D{i:02d}" for i in range(1, 7)}
    assert (df["status"].str.len() > 0).all()


def test_wp58_time_integral_module():
    from lfp.plan24_r2.time_integral_evaluator import (
        EVALUATOR_VERSION, rain_volume_rate_integral, emass_rate_integral)
    assert EVALUATOR_VERSION == "TIME_INTEGRAL_DIAGNOSTIC_V1"
    v = rain_volume_rate_integral(np.array([0.0, 0.5, 1.0]), np.array([10.0, 10.0, 10.0]), 1e6, 1.0)
    assert abs(v - 10000.0) < 1e-6
    assert emass_rate_integral(1.0, 1.0, 1.0, 1.0) == 0.0


def test_wp58_chain_ledger_conservation():
    df = pd.read_csv(REP / "WP58_RAIN_CHAIN_LEDGER.csv")
    assert (df["net_sum_0_240h"] > 0).all()
    cn = df[df["label"] == "CN65_analytic_from_P"].iloc[0]
    assert abs(float(cn["net_sum_0_240h"]) - 35.46) < 0.05
