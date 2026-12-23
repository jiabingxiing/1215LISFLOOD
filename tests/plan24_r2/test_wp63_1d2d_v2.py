"""WP63 1D-2D 守恒耦合第二轮测试。"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
REP = ROOT / "reports/plan24_r2"


def test_wp63_analytic_sections():
    df = pd.read_csv(REP / "WP63_ANALYTIC_SECTION_TESTS.csv")
    assert len(df) >= 3
    assert df["ok"].astype(str).str.lower().eq("true").all()


def test_wp63_control_volume_mask():
    df = pd.read_csv(REP / "WP63_CONTROL_VOLUME_ACCOUNTING.csv")
    assert (df["record"] == "channel_mask_cells").any()
    assert int(df.loc[df["record"] == "channel_mask_cells", "value"].iloc[0]) > 20000


def test_wp63_single_link_ledger_exchange():
    df = pd.read_csv(REP / "WP63_SINGLE_LINK_EXCHANGE_LEDGER.csv")
    assert len(df) == 720
    assert df["remaining_mismatch_m3"].abs().max() < 1e-6
    assert (df["direction"] == "1D->2D").any()


def test_wp63_scenarios_conservative():
    df = pd.read_csv(REP / "WP63_SCENARIO_MATRIX.csv")
    assert len(df) == 7
    assert df["max_exch_mismatch_m3"].max() < 1e-8
    assert df["max_wd2_m"].max() > 0
