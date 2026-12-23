"""WP57 证据血缘与评分合同审计测试。"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[2]
REP = ROOT / "reports/plan24_r2"
MAN = ROOT / "manifests/plan24_r2"
CFG = ROOT / "config/experiments/plan24_r2"


def test_wp57_metric_contracts_three_versions():
    p = CFG / "metric_contracts.yaml"
    assert p.exists()
    c = yaml.safe_load(p.read_text(encoding="utf-8"))
    ks = set(c["contracts"])
    assert {"E2_OFFICIAL_EVALUATOR_V0", "TIME_INTEGRAL_DIAGNOSTIC_V1",
            "E3_FUTURE_EVALUATOR_V2_PREREGISTERED"} <= ks
    assert c["contracts"]["E3_FUTURE_EVALUATOR_V2_PREREGISTERED"]["e3_status"] == "NOT_OPEN"
    assert c["contracts"]["E2_OFFICIAL_EVALUATOR_V0"]["historical_values"]["E2_C0_emass"] == 0.002465


def test_wp57_evidence_lineage_complete():
    df = pd.read_csv(REP / "WP57_EVIDENCE_LINEAGE.csv")
    assert len(df) == 14
    assert (df["provenance_status"] == "COMPLETE").all()
    assert df["artifact_sha256"].notna().all()
    assert df["evaluator_version"].ne("").all()


def test_wp57_subhour_knot_mismatch():
    df = pd.read_csv(REP / "WP57_SUBHOUR_KNOT_AUDIT.csv")
    m = df[df["mismatch_flag"].astype(str).str.lower() == "true"]
    assert len(m) == 1
    assert abs(float(m.iloc[0]["emass_official_v0"]) - 0.307597) < 1e-9
    assert abs(float(m.iloc[0]["emass_rate_integral_v1"]) - 0.001847) < 1e-6


def test_wp57_translation_and_manifest():
    t = pd.read_csv(REP / "WP57_COMPLETED_TRANSLATION.csv")
    assert len(t) == 15
    assert (t["completion_status"] == "COMPLETED_VALID").all()
    assert int(t["independent_validation"].sum()) == 0
    m = json.loads((MAN / "wp57_manifest.json").read_text(encoding="utf-8"))
    assert m["completion_status"] == "COMPLETED_VALID"
    assert m["git_head"].startswith("cb27440")
    from lfp.plan24_r2.completion import validate_manifest_fields
    assert validate_manifest_fields(m) == []


def test_wp57_e3_seal_untouched():
    e3 = json.loads((REP / "WP57_E3_COMMITMENT_VERIFY.json").read_text(encoding="utf-8"))
    assert e3["commitment_match"] is True
    assert e3["e3_open"] is False
    assert e3["verdict"] == "SEAL_VALID__E3_NOT_OPEN"
    assert e3["e3_observation_data_read"] is False
