"""WP67 统一比较测试。"""
from pathlib import Path
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
REP = ROOT / "reports/plan24_r2"


def test_wp67_unified_matrix():
    df = pd.read_csv(REP / "WP67_UNIFIED_COMPARISON_MATRIX.csv")
    assert df["method"].nunique() == 8
    assert df["n_valid"].sum() == 144


def test_wp67_failure_modes():
    df = pd.read_csv(REP / "WP67_FAILURE_MODE_CLASSIFICATION.csv")
    assert "REFERENCE_INVALID" in set(df["failure_mode"])
    assert df["n"].sum() == 152
