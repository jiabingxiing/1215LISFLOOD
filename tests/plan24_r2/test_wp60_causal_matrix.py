"""WP60 E2 因果响应矩阵测试。"""
from pathlib import Path
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
REP = ROOT / "reports/plan24_r2"


def test_wp60_matrix_rows():
    df = pd.read_csv(REP / "WP60_CAUSAL_RESPONSE_MATRIX.csv")
    assert len(df) == 51
    assert "factor_group" in df.columns
    assert df["nse_80704100"].notna().all()


def test_wp60_two_station_opposite():
    df = pd.read_csv(REP / "WP60_RESPONSE_DECOMPOSITION.csv")
    assert len(df) > 20
    assert (~df["same_sign"]).sum() > 0
