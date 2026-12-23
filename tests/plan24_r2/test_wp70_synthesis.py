"""WP70 跨 WP 综合报告测试。"""
from pathlib import Path
import json
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
REP = ROOT / "reports/plan24_r2"
MAN = ROOT / "manifests/plan24_r2"


def test_wp70_evidence_matrix():
    df = pd.read_csv(REP / "WP70_EVIDENCE_MATRIX.csv")
    assert len(df) == 13
    assert (df["completion_status"] == "COMPLETED_VALID").all()


def test_wp70_blockers_and_negatives():
    b = pd.read_csv(REP / "WP70_EXTERNAL_BLOCKERS.csv")
    n = pd.read_csv(REP / "WP70_NEGATIVE_RESULTS.csv")
    assert len(b) >= 5 and len(n) >= 8
    assert "E3" in " ".join(b["item"].astype(str))


def test_wp70_final_status():
    s = json.loads((REP / "WP70_FINAL_STATUS.json").read_text())
    assert s["independent_validation"] == 0
    assert s["production_candidate"] is False
    assert s["formal_guard"]["S11"] == "FAIL"
    assert s["formal_guard"]["E3"] == "NOT_OPEN"


def test_wp70_sha_index():
    df = pd.read_csv(REP / "WP70_MANIFEST_SHA256_INDEX.csv")
    assert len(df) > 50
    assert df["sha256"].str.len().eq(64).all()
