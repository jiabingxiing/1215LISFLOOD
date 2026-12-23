"""WP69 区域迁移测试。"""
from pathlib import Path
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
REP = ROOT / "reports/plan24_r2"


def test_wp69_tables():
    p = pd.read_csv(REP / "WP69_TRANSFER_PROTOCOL.csv")
    assert len(p) == 4
    assert (p["current_status"] == "NOT_EXECUTABLE").any()
    n = pd.read_csv(REP / "WP69_DATA_REQUIREMENTS.csv")
    assert len(n) >= 5
    h = pd.read_csv(REP / "WP69_PARAMETER_HIERARCHY.csv")
    assert len(h) >= 5
