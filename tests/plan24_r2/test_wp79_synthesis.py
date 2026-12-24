"""WP79 跨 WP 综合裁定测试。"""
import hashlib
import json
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
REP = ROOT / "reports/plan24_r2"
MAN = ROOT / "manifests/plan24_r2"


def test_evidence_matrix_all_completed_no_production():
    d = pd.read_csv(REP / "WP79_EVIDENCE_MATRIX.csv")
    assert len(d) == 8
    assert list(d["wp"]) == ["WP71", "WP72", "WP73", "WP74", "WP75", "WP76", "WP77", "WP78"]
    assert (d["completion_status"] == "COMPLETED_VALID").all()
    assert (d["independent_validation"] == 0).all()
    assert (d["production_status"] == "NOT_CANDIDATE").all()


def test_negative_blocker_next_hypothesis_tables():
    n = pd.read_csv(REP / "WP79_NEGATIVE_RESULTS.csv")
    b = pd.read_csv(REP / "WP79_EXTERNAL_BLOCKERS.csv")
    h = pd.read_csv(REP / "WP79_NEXT_HYPOTHESES.csv")
    assert len(n) >= 15
    assert len(b) >= 8 and "E3" in " ".join(b["item"].astype(str))
    assert (h["hypothesis_id"] == "H-WP75-1").any()
    assert "PROPOSED_NOT_TESTED" in set(h["status"].astype(str))


def test_final_status_and_invariants():
    s = json.loads((REP / "WP79_FINAL_STATUS.json").read_text())
    assert s["independent_validation"] == 0 and s["production_candidate"] is False
    assert s["formal_guard"]["S11"] == "FAIL" and s["formal_guard"]["E3"] == "NOT_OPEN"
    inv = json.loads((REP / "WP79_FINAL_INVARIANTS.json").read_text())
    assert inv["c0_hashes_equal_wp16_wp24"] is True
    assert inv["gates_equal_wp32_wp41"] is True
    assert inv["all_manifests_valid"] is True
    assert inv["independent_validation_total"] == 0
    assert inv["production_candidate_count"] == 0


def test_sha_index_hashes():
    ix = pd.read_csv(REP / "WP79_MANIFEST_SHA256_INDEX.csv")
    assert len(ix) > 100
    assert ix["sha256"].str.len().eq(64).all()
    for r in ix.itertuples(index=False):
        p = ROOT / r.file
        assert p.exists(), r.file
        assert hashlib.sha256(p.read_bytes()).hexdigest() == r.sha256, r.file


def test_wp79_report_and_manifest():
    assert (REP / "WP79_CROSS_WP_ADJUDICATION.md").exists()
    assert (ROOT / "PLAN24_R2_WP71_WP79_COMPLETION_REPORT.md").exists()
    import sys
    sys.path.insert(0, str(ROOT / "src"))
    from lfp.plan24_r2.completion import validate_manifest_fields
    m = json.loads((MAN / "wp79_manifest.json").read_text())
    assert validate_manifest_fields(m) == []
    assert m["completion_status"] == "COMPLETED_VALID"
    for f in m["deliverables"]:
        if f != "logs/wp79_full_pytest.log":
            assert (ROOT / f).exists(), f
