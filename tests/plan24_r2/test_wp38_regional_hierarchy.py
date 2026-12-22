"""WP38 tests (read-only): regional parameter hierarchy design."""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[2]
REP = ROOT / "reports/plan24_r2"
MAN = ROOT / "manifests/plan24_r2"
CFG = ROOT / "config/experiments/plan24_r2"


def test_manifest_and_layers():
    m = json.loads((MAN / "wp38_manifest.json").read_text())
    assert m["status"] == "PASS_DESIGN_ONLY"
    b = m["branch_status"]
    assert b["beta_fitted"] is False and b["calibration"] == "NONE"
    assert b["leave_one_event_out"] == "NOT_IDENTIFIABLE_NOW"
    assert b["leave_one_class_out"] == "BLOCKED_MISSING_FEATURES"
    assert b["independent_validation"] == "NONE"
    s = yaml.safe_load((CFG / "regional_parameter_schema_v2.yaml").read_text())
    assert s["status"] == "DESIGN_ONLY__NO_CALIBRATION"
    assert s["layer_order"][0] == "solver_global" and s["layer_order"][-1] == "observation_operator"
    assert s["regional_effect"]["beta"].startswith("NOT_FITTED")
    assert s["layers"]["urban_drainage"]["status"] == "DATA_MISSING_NO_CALIBRATION"
    assert "soil_lithology_karst" in s["layers"]["soil_geology_runoff"]["missing_features"]
    assert "event_forcing" in s["layers"]
    assert "not_a_static_parameter" in str(s["layers"]["event_forcing"])


def test_protocol_no_calibration_and_leakage():
    p = yaml.safe_load((CFG / "WP38_TRANSFER_VALIDATION_PROTOCOL.yaml").read_text())
    assert p["status"] == "PREREGISTERED_DESIGN__NOT_EXECUTED"
    names = [x["name"] for x in p["splits"]]
    assert "leave_one_event_out" in names and "leave_one_hydrogeomorphic_class_out" in names
    guards = " ".join(p["leakage_guards"])
    assert "SAR" in guards and "GloFAS" in guards and "E2" in guards
    assert "不得用事件最大化 CSI/NSE" in guards
    assert p["available_events"]["E3_blind"].startswith("NOT_OPEN")


def test_region_evidence_classification():
    e = pd.read_csv(REP / "WP38_REGION_CLASS_EVIDENCE.csv", encoding="utf-8-sig")
    assert len(e) == 4
    e2 = e[e.case == "E2"].iloc[0]
    assert e2["class_candidate"] == "mountain_bedrock_or_karst_UNRESOLVED"
    assert e2["n_field_surveyed_sections"] == 0
    assert e2["channel_section_count"] == 109
    for col in ("soil_lithology_karst", "drainage_structure_density", "tidal_backwater_flag"):
        assert (e[col] == "MISSING").all()
    assert e[e.case == "guigang"].iloc[0]["class_candidate"] == "alluvial_valley_floodplain"
    assert e[e.case == "jiulong"].iloc[0]["class_candidate"] == "low_relief_plain_floodplain"


def test_no_region_best_parameters_claimed():
    txt = (REP / "WP38_REGIONAL_PARAMETER_HIERARCHY.md").read_text(encoding="utf-8")
    assert "未训练 β" in txt and "没有拟合任何跨区共享系数" in txt
    assert "DESIGN_ONLY" in txt
    assert "0 条实测" in txt
    for bad in ("最优参数 =", "率定值 0.0", "验证通过"):
        assert bad not in txt
