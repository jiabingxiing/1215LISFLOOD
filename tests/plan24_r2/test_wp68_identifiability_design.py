"""WP68 可辨识性设计测试。"""
from pathlib import Path
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
REP = ROOT / "reports/plan24_r2"


def test_wp68_matrix_and_acquisition():
    d = pd.read_csv(REP / "WP68_IDENTIFIABILITY_MATRIX.csv")
    assert len(d) == 10
    assert d["identifiability_status"].notna().all()
    a = pd.read_csv(REP / "WP68_DATA_ACQUISITION_VALUE.csv")
    assert len(a) >= 5
