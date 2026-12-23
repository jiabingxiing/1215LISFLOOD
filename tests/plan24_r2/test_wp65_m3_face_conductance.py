"""WP65 M3 面导通闭合测试。"""
from pathlib import Path
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
REP = ROOT / "reports/plan24_r2"


def test_wp65_matrix():
    df = pd.read_csv(REP / "WP65_FACE_CONDUCTANCE_MATRIX.csv")
    assert len(df) == 35
    assert df["pattern"].nunique() == 7
    assert df["estimator"].nunique() == 5
    assert df["rel_err"].notna().all()


def test_wp65_uniform_exact():
    df = pd.read_csv(REP / "WP65_FACE_CONDUCTANCE_MATRIX.csv")
    # uniform: all estimators equal exact ~ 1/n? exact equals 1/n = 20
    u = df[df["pattern"] == "UNIFORM"]
    assert (u["rel_err"] < 1e-6).any()
