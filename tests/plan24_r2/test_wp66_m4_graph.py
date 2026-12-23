"""WP66 M4 图连通测试。"""
from pathlib import Path
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
REP = ROOT / "reports/plan24_r2"


def test_wp66_graph_matrix():
    df = pd.read_csv(REP / "WP66_M4_GRAPH_CONNECTIVITY_MATRIX.csv")
    assert len(df) == 7
    assert "percolates" in df.columns
    assert df["graph_build_ms"].notna().all()
    assert (df["percolates"] == True).any()
    assert (df["percolates"] == False).any()
